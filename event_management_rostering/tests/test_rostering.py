from datetime import timedelta

from odoo.exceptions import AccessError, UserError
from odoo.fields import Command
from odoo.tests import tagged

from odoo.addons.event_management.tests.common import EventCase


@tagged('post_install', '-at_install')
class TestRostering(EventCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.planner = cls._user('planner', 'event_edit_all')
        cls.planner.group_ids = [Command.link(cls.env.ref('advanced_rostering.group_roster_edit_draft').id)]

    def _wizard(self, event=None, **values):
        event = (event or self.event).with_user(self.planner)
        return self.env['em.shift.wizard'].with_user(self.planner).with_context(
            event.action_em_add_shifts()['context']).create(values)

    def test_add_shifts(self):
        self.event.with_user(self.planner).action_em_create_duty()
        duty = self.event.duty_ids
        worker = self._user('worker')
        self._wizard(quantity=3, user_ids=worker.ids).action_add()
        shifts = self.event.em_shift_ids
        self.assertEqual(len(shifts), 3)
        self.assertEqual(shifts.duty_id, duty)
        self.assertEqual(shifts.user_id, worker)
        self.assertEqual(set(shifts.mapped('date')), {self.event._em_days()[0]})
        self.assertEqual((self.event.em_shift_count, self.event.em_open_shift_count), (3, 2))
        self.assertEqual(shifts.roster_id.name, 'Spring Market')
        self._wizard().action_add()
        self.assertEqual(len(self.event.em_shift_ids.roster_id), 1, 'the same roster is used again')

    def test_several_days_over_two_rosters(self):
        duty = self.env['rostering.duty'].create({'name': 'Set Up'})
        start = self.event._em_days()[0]
        self._wizard(duty_id=duty.id, date_to=start + timedelta(days=7)).action_add()
        self.assertEqual(len(self.event.em_shift_ids), 8)
        self.assertEqual(self.event.duty_ids, duty)
        for shift in self.event.em_shift_ids:
            self.assertTrue(shift.roster_id.date_start <= shift.date <= shift.roster_id.date_end)

    def test_too_many_people(self):
        duty = self.env['rostering.duty'].create({'name': 'Set Up'})
        with self.assertRaises(UserError):
            self._wizard(duty_id=duty.id, user_ids=[self._user('a').id, self._user('b').id]).action_add()

    def test_needs_rostering_rights(self):
        user = self._user('u', 'event_edit_all')
        with self.assertRaises(AccessError):
            self.env['em.shift.wizard'].with_user(user).create({})
