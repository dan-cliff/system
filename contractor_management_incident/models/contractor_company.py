from odoo import fields, models


class ContractorCompany(models.Model):
    _inherit = 'contractor.company'

    contractor_incident_count = fields.Integer('Incidents Count', compute='_compute_contractor_incident_count')

    def _compute_contractor_incident_count(self):
        self._contractor_link_count('incident.report', 'contractor_incident_count')

    def action_view_contractor_incident(self):
        return self._contractor_link_action('incident.report', self.env._('Incidents'), 'incident_management.action_incident_report_all')
