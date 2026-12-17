from odoo import fields, models


class ContractorCompany(models.Model):
    _inherit = 'contractor.company'

    contractor_risk_count = fields.Integer('Risk Assessments Count', compute='_compute_contractor_risk_count')

    def _compute_contractor_risk_count(self):
        self._contractor_link_count('risk.assessment', 'contractor_risk_count')

    def action_view_contractor_risk(self):
        return self._contractor_link_action('risk.assessment', self.env._('Risk Assessments'), 'risk_management.action_risk_assessment')
