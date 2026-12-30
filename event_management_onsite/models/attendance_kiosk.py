from datetime import timedelta

from odoo import fields, models


class AdvancedAttendanceKiosk(models.Model):
    _inherit = 'advanced.attendance.kiosk'

    def _kiosk_handle_scan(self, code):
        """Sign in to the event with a scanned ticket."""
        result = super()._kiosk_handle_scan(code)
        barcode = ''.join(str(code or '').split()).upper()
        if result or not barcode.startswith('EVT'):
            return result
        attendee = self.env['em.attendee'].sudo().search([('barcode', '=', barcode)], limit=1)
        if not attendee:
            return self._em_scan_result('error', self.env._('Ticket not recognised'),
                                        self.env._('Please see the event staff.'))
        event, registration = attendee.event_id, attendee.registration_id
        who = registration.business_name or attendee.name
        if event.onsite_location_id != self.work_location_id:
            # Says nothing about whose ticket it is or where it belongs.
            return self._em_scan_result('error', self.env._('This ticket is for another event'),
                                        self.env._('Please see the event staff.'))
        if registration.state != 'confirmed' or event.state == 'cancelled':
            return self._em_scan_result('error', self.env._('This ticket is not valid'), who, event.name,
                                        self.env._('Please see the event staff.'))
        # A repeating event shares its kiosk. People may arrive a day early,
        # to set up or for their accommodation.
        today = event._em_local(fields.Datetime.now()).date()
        days = event._em_days()
        if not days[0] - timedelta(days=1) <= today <= days[-1]:
            return self._em_scan_result('error', self.env._('This ticket is for another day'), who,
                                        event.name, event._em_dates_label())
        if attendee.checked_in_date:
            return self._em_scan_result(
                'info', self.env._('Already signed in'), who, attendee.ticket_name,
                self.env._('Signed in at %s', event._em_local(attendee.checked_in_date).strftime('%d/%m/%Y %H:%M')))
        attendee._em_check_in()
        lines = [attendee.ticket_name, event.name]
        if registration.stall_location:
            lines.append(self.env._('Your stall: %s', registration.stall_location))
        return self._em_scan_result('success', self.env._('Welcome, %s!', who), *lines)

    def _em_scan_result(self, kind, title, *lines):
        return {'kind': kind, 'title': title, 'lines': [line for line in lines if line]}
