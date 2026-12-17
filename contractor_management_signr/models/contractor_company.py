from odoo import fields, models


class ContractorCompany(models.Model):
    _inherit = 'contractor.company'

    contractor_sign_request_count = fields.Integer('Sign Requests Count', compute='_compute_contractor_sign_request_count')

    def _compute_contractor_sign_request_count(self):
        self._contractor_link_count('signr.request', 'contractor_sign_request_count')

    def action_view_contractor_sign_request(self):
        return self._contractor_link_action('signr.request', self.env._('Sign Requests'), 'signr.action_signr_request')
