from datetime import datetime, timedelta

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, tagged

from .common import EventCase


@tagged('post_install', '-at_install')
class TestEvent(EventCase):

    def _series(self, event, **values):
        start = event._em_local(event.date_start).date()
        series = self.env['em.event.series'].create({
            'template_event_id': event.id, 'date_start': start,
            self.env['em.event.series']._em_weekday_field(start): True, **values})
        series.action_generate()
        return series

    def test_dates_are_shown_dd_mm_yyyy_in_the_event_timezone(self):
        event = self._make_event(date_start=datetime(2027, 1, 9, 22), date_end=datetime(2027, 1, 10, 4))
        self.assertEqual(event._em_dates_label(), '10/01/2027 09:00 – 15:00')
        self.assertEqual(event.display_name, 'Spring Market (10/01/2027)')

    def test_form(self):
        with Form(self.env['em.event']) as form:
            form.name = 'Fair'
            form.type_id = self.type_all
            form.date_start = datetime(2027, 3, 1, 0)
            with form.ticket_ids.new() as ticket:
                ticket.name = 'Adult'
        event = form.save()
        self.assertEqual(event.ticket_ids.product_id, self.env.ref('event_management.product_event_ticket'))
        self.assertEqual(event.date_end, datetime(2027, 3, 1, 8))

    def test_type_decides_vendor_purchase_but_event_can_change_it(self):
        self.type_all.vendor_online_purchase = True
        event = self._make_event()
        self.assertTrue(event.vendor_online_purchase)
        event.vendor_online_purchase = False
        event.name = 'Other'
        self.assertFalse(event.vendor_online_purchase)

    def test_weekly_series_keeps_local_time_over_daylight_saving(self):
        # Melbourne leaves daylight saving on 04/04/2027.
        event = self._make_event(date_start=datetime(2027, 3, 27, 22), date_end=datetime(2027, 3, 28, 4))
        event.accommodation_ids.write({'date_from': '2027-03-27', 'date_to': '2027-03-29'})
        series = self._series(event, frequency='weekly', end_type='count', count=3)
        events = series.event_ids.sorted('date_start')
        self.assertEqual([e._em_dates_label() for e in events], [
            '28/03/2027 09:00 – 15:00', '04/04/2027 09:00 – 15:00', '11/04/2027 09:00 – 15:00'])
        self.assertEqual(events[1].accommodation_ids.date_from, fields.Date.to_date('2027-04-03'))
        self.assertEqual(events.mapped('name'), ['Spring Market'] * 3)
        self.assertEqual(set(events.mapped('state')), {'confirmed'})
        self.assertEqual(len(events[2].ticket_ids), 2)

    def test_monthly_series(self):
        event = self._make_event(date_start=datetime(2027, 1, 9, 22), date_end=datetime(2027, 1, 10, 4))
        series = self._series(event, frequency='monthly', month_by='weekday', end_type='until', until='2027-04-30')
        dates = [e._em_local(e.date_start).strftime('%d/%m') for e in series.event_ids.sorted('date_start')]
        self.assertEqual(dates, ['10/01', '14/02', '14/03', '11/04'])  # 2nd Sundays
        series = self._series(
            self._make_event(date_start=datetime(2027, 1, 30, 22), date_end=datetime(2027, 1, 31, 4)),
            frequency='monthly', month_by='date', end_type='count', count=3)
        dates = [e._em_local(e.date_start).strftime('%d/%m') for e in series.event_ids.sorted('date_start')]
        self.assertEqual(dates, ['31/01', '28/02', '31/03'])

    def test_endless_series_is_topped_up_once(self):
        self.env['ir.config_parameter'].set_param('event_management.series_months', 3)
        series = self._series(self.event, frequency='weekly', end_type='forever')
        count = len(series.event_ids)
        self.assertGreater(count, 5)
        (series.event_ids - self.event)[0].unlink()
        self.env['em.event.series']._cron_generate()
        self.assertEqual(len(series.event_ids), count - 1, 'a deleted date does not come back')

    def test_apply_to_following(self):
        series = self._series(self.event, frequency='weekly', end_type='count', count=4)
        first, second, third, fourth = series.event_ids.sorted('date_start')
        self._register(event=fourth, items={fourth.ticket_ids[0]: 1})
        second.write({'summary': 'New', 'date_end': second.date_end + timedelta(hours=1)})
        second.ticket_ids[1].price = 25
        second.action_apply_to_following()
        self.assertFalse(first.summary)
        self.assertEqual(third.summary, 'New')
        self.assertEqual(third.date_end - third.date_start, timedelta(hours=7))
        self.assertEqual(third.ticket_ids.mapped('price'), [0, 25])
        self.assertEqual(fourth.ticket_ids.mapped('price'), [0, 20])

    def test_stop_series_keeps_booked_events(self):
        series = self._series(self.event, frequency='weekly', end_type='count', count=4)
        booked = series.event_ids.sorted('date_start')[2]
        self._register(event=booked, items={booked.ticket_ids[0]: 1})
        series.action_stop()
        self.assertEqual(series.event_ids, self.event | booked)

    def test_deleting_the_first_event_keeps_the_series(self):
        series = self._series(self.event, frequency='weekly', end_type='count', count=3)
        self.event.unlink()
        self.assertTrue(series.exists())
        self.assertEqual(len(series.event_ids), 2)

    def test_series_rule_checks(self):
        with self.assertRaises(ValidationError):
            self._series(self.event, frequency='weekly', end_type='until', until='2020-01-01')

    def test_event_with_registrations_is_not_deleted(self):
        self._register()
        with self.assertRaises(UserError):
            self.event.unlink()

    def test_finished_by_cron(self):
        self.event.write({'date_start': '2026-01-01 00:00:00', 'date_end': '2026-01-01 05:00:00'})
        self.env['em.event']._cron_finish_events()
        self.assertEqual(self.event.state, 'done')
