from datetime import timedelta

from odoo import api, fields, models


class TravelPresence(models.Model):
    """One day a traveller is at the destination of a booking.

    For a company location it stands behind one of Odoo's one-day working
    locations (``hr.employee.location``), so the usual location is never edited,
    and remembers the one-day location it replaced. Written by ``_sync`` only."""
    _name = 'travel.presence'
    _description = 'Travel Presence'
    _order = 'date, id'
    _rec_name = 'date'

    employee_id = fields.Many2one('hr.employee', string='Employee', required=True, ondelete='cascade')
    date = fields.Date(string='Date', required=True)
    booking_id = fields.Many2one('travel.booking', string='Booking', required=True, index=True, ondelete='cascade')
    work_location_id = fields.Many2one('hr.work.location', string='Company Location', ondelete='cascade',
                                       help='Empty: travelling somewhere else.')
    replaced_location_id = fields.Many2one('hr.work.location', string='Replaced Location', ondelete='set null')

    _employee_date_uniq = models.Constraint('unique(employee_id, date)', 'One place per employee and day.')

    @api.model
    def _wanted(self, employees, today):
        """``{(employee, day): booking}`` from today on. On a day with two
        destinations the later arrival counts."""
        bookings = self.env['travel.booking'].sudo().search([
            ('state', '=', 'booked'), ('company_id.travel_presence', '=', True),
            ('trip_id.traveller_ids', 'in', employees.ids), ('stay_to', '>=', today)])
        wanted = {}
        for booking in bookings.sorted(lambda b: (b.stay_from, b.destination_type == 'company', b.id)):
            for employee in booking.trip_id.traveller_ids & employees:
                day = max(booking.stay_from, today)
                while day <= booking.stay_to:
                    wanted[employee, day] = booking
                    day += timedelta(days=1)
        return wanted

    @api.model
    def _sync(self, employees):
        """Bring the days from today on in line with the bookings. Past days stay
        as they were."""
        self = self.sudo()  # noqa: PLW0642 - people can't write each other's location
        employees = employees.sudo()
        if not employees:
            return
        today = fields.Date.today()
        wanted = self._wanted(employees, today)
        current = {(presence.employee_id, presence.date): presence for presence in self.search(
            [('employee_id', 'in', employees.ids), ('date', '>=', today)])}
        for key, presence in current.items():
            booking = wanted.get(key)
            if not booking or booking.work_location_id != presence.work_location_id:
                presence._release()
            elif booking != presence.booking_id:
                presence.booking_id = booking
        for (employee, day), booking in wanted.items():
            presence = current.get((employee, day))
            if presence and presence.exists():
                continue
            location = booking.work_location_id
            presence = self.create({
                'employee_id': employee.id, 'date': day, 'booking_id': booking.id, 'work_location_id': location.id})
            if location:
                one_day = presence._one_day_location()
                if one_day:
                    presence.replaced_location_id = one_day.work_location_id
                    one_day.work_location_id = location
                else:
                    one_day.create({'employee_id': employee.id, 'date': day, 'work_location_id': location.id})
        employees.invalidate_recordset(['exceptional_location_id'])

    def _one_day_location(self):
        self.ensure_one()
        return self.env['hr.employee.location'].search(
            [('employee_id', '=', self.employee_id.id), ('date', '=', self.date)], limit=1)

    def _release(self):
        """Undo the day, unless someone chose another location since."""
        for presence in self:
            one_day = presence._one_day_location() if presence.work_location_id else None
            if one_day and one_day.work_location_id == presence.work_location_id:
                if presence.replaced_location_id:
                    one_day.work_location_id = presence.replaced_location_id
                else:
                    one_day.unlink()
        self.unlink()
