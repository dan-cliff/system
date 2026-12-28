from odoo import fields, models


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    hr_icon_display = fields.Selection(selection_add=[('presence_travel', 'Travelling for Work')])

    def _compute_presence_icon(self):
        super()._compute_presence_icon()
        self._show_travelling()

    def _show_travelling(self):
        """Travelling somewhere other than a company location, unless the worker is
        signed in, online or on leave. Company locations show as Odoo's working
        location of the day."""
        travelling = self.env['travel.presence'].sudo().search([
            ('employee_id', 'in', self.ids), ('date', '=', fields.Date.context_today(self)),
            ('work_location_id', '=', False), ('booking_id.company_id.travel_presence', '=', True)]).employee_id.ids
        for employee in self:
            if (employee.id in travelling and employee.hr_presence_state not in ('present', 'archive')
                    and not (employee.hr_icon_display or '').startswith('presence_holiday')):
                employee.hr_icon_display = 'presence_travel'
                employee.show_hr_icon_display = True
