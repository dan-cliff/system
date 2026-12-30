from odoo import fields, models


class ContractorCompany(models.Model):
    _inherit = 'contractor.company'

    contractor_asset_count = fields.Integer('Assets Count', compute='_compute_contractor_asset_count')

    def _compute_contractor_asset_count(self):
        self._contractor_link_count('asset.asset', 'contractor_asset_count')

    def action_view_contractor_asset(self):
        return self._contractor_link_action('asset.asset', self.env._('Assets'), 'asset_management.action_asset_asset')
