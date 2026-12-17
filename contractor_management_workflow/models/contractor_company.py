from odoo import fields, models


class ContractorCompany(models.Model):
    _inherit = 'contractor.company'

    contractor_automation_count = fields.Integer('Automations Count', compute='_compute_contractor_automation_count')

    def _compute_contractor_automation_count(self):
        self._contractor_link_count('wf.automation', 'contractor_automation_count')

    def action_view_contractor_automation(self):
        return self._contractor_link_action('wf.automation', self.env._('Automations'), 'workflow_automation.action_wf_automation')
