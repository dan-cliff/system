from odoo import fields, models


class ContractorCompany(models.Model):
    _inherit = 'contractor.company'

    contractor_checklist_count = fields.Integer('Checklists Count', compute='_compute_contractor_checklist_count')

    def _compute_contractor_checklist_count(self):
        self._contractor_link_count('checklist.checklist', 'contractor_checklist_count')

    def action_view_contractor_checklist(self):
        return self._contractor_link_action('checklist.checklist', self.env._('Checklists'), 'checklists.action_checklist')
