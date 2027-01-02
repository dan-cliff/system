from datetime import timedelta

from odoo.tests import tagged

from odoo.addons.event_management.tests.common import EventCase


@tagged('post_install', '-at_install')
class TestTimesheet(EventCase):

    def _log(self, user, work_type, day, hours):
        Sheet = self.env['advanced.timesheet']
        values = {'user_id': user.id}
        if 'date_start' in Sheet._fields:
            values['date_start'] = day
        sheet = Sheet.search([('user_id', '=', user.id), ('date_start', '<=', day), ('date_end', '>=', day)], limit=1) \
            or Sheet.create(values)
        return self.env['advanced.timesheet.line'].create({
            'sheet_id': sheet.id, 'work_type_id': work_type.id, 'date': day, 'unit_amount': hours})

    def test_hours_of_everyone(self):
        planner = self._user('planner', 'event_edit_all')
        self.event.with_user(planner).action_em_create_work_type()
        work_type = self.event.work_type_ids
        day = self.event._em_days()[0]
        self._log(self._user('a'), work_type, day, 5)
        self._log(self._user('b'), work_type, day - timedelta(days=3), 2.5)
        self.event.invalidate_recordset()
        self.assertEqual(self.event.with_user(planner).em_hours_worked, 7.5)

    def test_shared_work_type_counts_on_the_event_days(self):
        self.event.action_em_create_work_type()
        other = self._make_event(date_start=self.event.date_start + timedelta(days=7),
                                 date_end=self.event.date_end + timedelta(days=7),
                                 work_type_ids=self.event.work_type_ids.ids)
        user = self._user('a')
        self._log(user, self.event.work_type_ids, self.event._em_days()[0], 5)
        self._log(user, self.event.work_type_ids, other._em_days()[0], 3)
        (self.event | other).invalidate_recordset()
        self.assertEqual((self.event.em_hours_worked, other.em_hours_worked), (5, 3))
