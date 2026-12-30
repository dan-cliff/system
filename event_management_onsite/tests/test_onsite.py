import json
from datetime import timedelta

from odoo import fields
from odoo.tests import HttpCase, tagged

from odoo.addons.event_management.tests.common import EventCase


@tagged('post_install', '-at_install')
class TestOnSite(EventCase, HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        now = fields.Datetime.now()
        cls.event.write({
            'date_start': now, 'date_end': now + timedelta(hours=1),
            'venue_id': cls.env['em.venue'].create({'name': 'Hall', 'street': '1 Main St', 'city': 'Ballarat'}).id})
        cls.event.with_user(cls._user('planner', 'event_edit_all')).action_em_create_onsite_location()
        cls.kiosk = cls.env['advanced.attendance.kiosk'].search(
            [('work_location_id', '=', cls.event.onsite_location_id.id)])

    def _scan(self, code, kiosk=None):
        return self.url_open(
            f'/onsite/{(kiosk or self.kiosk).access_token}/identify', data=json.dumps({'method': 'badge', 'badge': code}),
            headers={'Content-Type': 'application/json'}).json()

    def test_location(self):
        self.assertEqual(self.event.onsite_location_id.address_id.city, 'Ballarat')
        self.assertEqual(len(self.kiosk), 1)
        self.assertFalse(self.kiosk.identify_name, 'employee names are not shown to the public')

    def test_scan_ticket(self):
        attendee = self._register().attendee_ids
        result = self._scan(attendee.barcode)['result']
        self.assertEqual((result['kind'], result['title']), ('success', 'Welcome, Sam Lee!'))
        attendee.invalidate_recordset()
        self.assertTrue(attendee.is_checked_in)
        self.assertEqual(self._scan(attendee.barcode.lower())['result']['kind'], 'info')

    def test_refused(self):
        registration = self._register()
        barcode = registration.attendee_ids.barcode
        other = self._make_event(onsite_location_id=self.event.onsite_location_id.id)
        early = self._register(event=other, items={other.ticket_ids[0]: 1}).attendee_ids
        self.assertEqual(self._scan(early.barcode)['result']['title'], 'This ticket is for another day')
        other.onsite_location_id = False
        result = self._scan(early.barcode)['result']
        self.assertEqual(result['title'], 'This ticket is for another event')
        self.assertNotIn('Sam Lee', json.dumps(result))
        registration.action_cancel()
        self.assertEqual(self._scan(barcode)['result']['title'], 'This ticket is not valid')
        self.assertEqual(self._scan('EVT123')['result']['title'], 'Ticket not recognised')
        self.assertFalse((registration.attendee_ids | early).filtered('is_checked_in'))
        self.assertEqual(self._scan('123')['status'], 'error')

    def test_employees_still_sign_in(self):
        self.env['hr.employee'].create({'name': 'Kim Staff', 'barcode': '4455'})
        self.assertEqual(self._scan('4455')['employee']['name'], 'Kim Staff')
