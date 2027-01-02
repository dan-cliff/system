from odoo import fields, models


class ContractorCompany(models.Model):
    _inherit = 'contractor.company'

    contractor_hazard_count = fields.Integer('Hazards Count', compute='_compute_contractor_hazard_count')

    def _compute_contractor_hazard_count(self):
        self._contractor_link_count('hazard.report', 'contractor_hazard_count')

    def action_view_contractor_hazard(self):
        return self._contractor_link_action('hazard.report', self.env._('Hazards'), 'hazard_management.action_hazard_report')
