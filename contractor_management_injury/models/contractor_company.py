from odoo import fields, models


class ContractorCompany(models.Model):
    _inherit = 'contractor.company'

    contractor_injury_case_count = fields.Integer('Injury Cases Count', compute='_compute_contractor_injury_case_count')

    def _compute_contractor_injury_case_count(self):
        self._contractor_link_count('injury.rtw.case', 'contractor_injury_case_count')

    def action_view_contractor_injury_case(self):
        return self._contractor_link_action('injury.rtw.case', self.env._('Injury Cases'), 'injury_management.action_injury_rtw_case_all')
