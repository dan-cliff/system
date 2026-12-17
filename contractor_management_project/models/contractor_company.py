from odoo import fields, models


class ContractorCompany(models.Model):
    _inherit = 'contractor.company'

    contractor_project_count = fields.Integer('Projects Count', compute='_compute_contractor_project_count')
    contractor_task_count = fields.Integer('Tasks Count', compute='_compute_contractor_task_count')

    def _compute_contractor_project_count(self):
        self._contractor_link_count('advanced.project', 'contractor_project_count')

    def action_view_contractor_project(self):
        return self._contractor_link_action('advanced.project', self.env._('Projects'), 'advanced_projects.advanced_project_action')

    def _compute_contractor_task_count(self):
        self._contractor_link_count('advanced.project.task', 'contractor_task_count')

    def action_view_contractor_task(self):
        return self._contractor_link_action('advanced.project.task', self.env._('Tasks'), 'advanced_projects.advanced_project_task_action_all')
