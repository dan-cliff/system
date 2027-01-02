from odoo.exceptions import AccessError
from odoo.fields import Command
from odoo.tests import Form, new_test_user, tagged

from .common import EventCase


@tagged('post_install', '-at_install')
class TestAccess(EventCase):

    def _create(self, user):
        return self.env['em.event'].with_user(user).create({
            'name': 'Mine', 'type_id': self.type_all.id, 'date_start': '2027-05-01 00:00:00',
            'date_end': '2027-05-01 05:00:00', 'ticket_ids': [Command.create({'name': 'Adult'})]})

    def test_nothing_without_a_permission(self):
        for user in (self._user('plain'), self._user('member', 'user')):
            with self.assertRaises(AccessError):
                self.event.with_user(user).read(['name'])
            with self.assertRaises(AccessError):
                self._create(user)

    def test_create_only(self):
        event = self._create(self._user('u', 'event_create_only'))
        self.assertEqual(event.ticket_ids.name, 'Adult')
        with self.assertRaises(AccessError):
            event.name = 'x'

    def test_edit_own(self):
        user = self._user('u', 'event_edit_own')
        event = self._create(user)
        event.name = 'x'
        event.ticket_ids.price = 5
        event.ticket_ids.unlink()
        with self.assertRaises(AccessError):
            event.unlink()
        with self.assertRaises(AccessError):
            self.event.with_user(user).name = 'x'
        self.event.user_id = user
        self.event.with_user(user).name = 'x'

    def test_edit_team(self):
        boss, worker = self._user('boss', 'event_edit_team'), self._user('worker', 'event_edit_own')
        Employee = self.env['hr.employee']
        manager = Employee.create({'name': 'Boss', 'user_id': boss.id})
        Employee.create({'name': 'Worker', 'user_id': worker.id, 'parent_id': manager.id})
        event = self._create(worker)
        event.with_user(boss).name = 'x'
        with self.assertRaises(AccessError):
            self.event.with_user(boss).name = 'x'

    def test_delete(self):
        user = self._user('u', 'event_edit_all', 'event_delete_own')
        self._create(user).unlink()
        with self.assertRaises(AccessError):
            self._make_event().with_user(user).unlink()
        self._make_event().with_user(self._user('d', 'event_view_all', 'event_delete_all')).unlink()

    def test_repeat_with_edit_own(self):
        user = self._user('u', 'event_edit_own')
        event = self._create(user)
        action = event.action_repeat()
        series = self.env['em.event.series'].with_user(user).with_context(action['context']).create(
            {'end_type': 'count', 'count': 3})
        series.action_generate()
        self.assertEqual(len(series.event_ids), 3)
        series.action_stop()
        self.assertEqual(series.event_ids, event)

    def test_confirm_and_check_in_are_permissions(self):
        registration = self._register('vendor', {self.stall: 1}, business_name='B')
        editor = self._user('editor', 'registration_edit_all', 'event_view_all')
        with self.assertRaises(AccessError):
            registration.with_user(editor).action_confirm()
        registration.with_user(self._user('c', 'registration_view_all', 'registration_confirm')).action_confirm()
        attendee = registration.attendee_ids
        with self.assertRaises(AccessError):
            attendee.with_user(editor).action_check_in()
        door = self._user('door', 'registration_view_all', 'attendee_check_in')
        attendee.with_user(door).action_check_in()
        self.assertEqual(attendee.checked_in_by_id, door)

    def test_event_picker(self):
        Event = self.env['em.event']
        names = lambda user, **kw: Event.with_user(user).with_context(em_event_pick=True).web_name_search(
            'Spring', {'display_name': {}}, **kw)
        plain = self._user('plain')
        self.assertTrue(names(plain))
        with self.assertRaises(AccessError):
            names(plain, domain=[('note', 'ilike', 'secret')])
        with self.assertRaises(AccessError):
            names(new_test_user(self.env, 'portal_em', groups='base.group_portal'))

    def test_other_company(self):
        company = self.env['res.company'].create({'name': 'Other'})
        event = self._make_event(company_id=company.id)
        user = self._user('u', 'event_view_all')
        with self.assertRaises(AccessError):
            event.with_user(user).read(['name'])

    def test_forms_open_with_only_events_permissions(self):
        """Also with whatever the installed integration modules add."""
        planner = self._user('planner', 'event_edit_all', 'registration_edit_all')
        event = self.event.with_user(planner)
        for name in ('action_em_create_work_type', 'action_em_create_duty', 'action_em_create_helpdesk_team',
                     'action_em_create_onsite_location'):
            if hasattr(event, name):
                getattr(event, name)()
        registration = self._register('vendor', {self.stall: 1}, business_name='B').with_user(planner)
        self.env.invalidate_all()
        for record in (event, registration):
            with Form(record) as form:
                form.note = '<p>Seen</p>'
            for view_type in ('list', 'search') + (('calendar',) if record is event else ()):
                record.get_views([(False, view_type)])
