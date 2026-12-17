from odoo import fields, models


class ContractorCompany(models.Model):
    _inherit = 'contractor.company'

    contractor_training_count = fields.Integer('Training Record Count', compute='_compute_contractor_training_count')

    def _compute_contractor_training_count(self):
        self._contractor_link_count('lms.employee.record', 'contractor_training_count')

    def action_view_contractor_training(self):
        return self._contractor_link_action(
            'lms.employee.record', self.env._('Training Records'), 'learning_management.action_lms_employee_record')

    def write(self, vals):
        res = super().write(vals)
        if 'service_ids' in vals:
            self.sudo().worker_ids._sync_training_packages()
        return res
