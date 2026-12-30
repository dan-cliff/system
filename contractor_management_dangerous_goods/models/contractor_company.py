from odoo import fields, models


class ContractorCompany(models.Model):
    _inherit = 'contractor.company'

    contractor_chemical_count = fields.Integer('Chemicals Count', compute='_compute_contractor_chemical_count')
    contractor_asbestos_count = fields.Integer('Asbestos Items Count', compute='_compute_contractor_asbestos_count')

    def _compute_contractor_chemical_count(self):
        self._contractor_link_count('dg.chemical', 'contractor_chemical_count')

    def action_view_contractor_chemical(self):
        return self._contractor_link_action('dg.chemical', self.env._('Chemicals'), 'dangerous_goods.action_dg_chemical_all')

    def _compute_contractor_asbestos_count(self):
        self._contractor_link_count('dg.asbestos', 'contractor_asbestos_count')

    def action_view_contractor_asbestos(self):
        return self._contractor_link_action('dg.asbestos', self.env._('Asbestos Items'), 'dangerous_goods.action_dg_asbestos_all')
