from odoo import fields, models


class ContractorCompany(models.Model):
    _inherit = 'contractor.company'

    contractor_attendance_count = fields.Integer('Attendances Count', compute='_compute_contractor_attendance_count')

    def _compute_contractor_attendance_count(self):
        self._contractor_link_count('advanced.attendance', 'contractor_attendance_count')

    def action_view_contractor_attendance(self):
        return self._contractor_link_action('advanced.attendance', self.env._('Attendances'), 'advanced_attendance.action_advanced_attendance')
