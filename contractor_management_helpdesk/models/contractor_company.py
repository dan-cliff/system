from odoo import fields, models


class ContractorCompany(models.Model):
    _inherit = 'contractor.company'

    contractor_ticket_count = fields.Integer('Tickets Count', compute='_compute_contractor_ticket_count')

    def _compute_contractor_ticket_count(self):
        self._contractor_link_count('helpdesk.ticket', 'contractor_ticket_count')

    def action_view_contractor_ticket(self):
        return self._contractor_link_action('helpdesk.ticket', self.env._('Tickets'), 'helpdesk_management.helpdesk_ticket_action_main')
