from odoo import fields, models


class ContractorCompany(models.Model):
    _inherit = 'contractor.company'

    action_ids = fields.One2many('advanced.action', 'contractor_company_id', string='Actions')
    action_open_count = fields.Integer('Open Action Count', compute='_compute_action_open_count')

    def _compute_action_open_count(self):
        self._contractor_link_count(
            'advanced.action', 'action_open_count', [('state', 'in', ('open', 'in_progress'))])

    def action_open_actions(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Actions'),
            'res_model': 'advanced.action',
            'view_mode': 'list,kanban,form',
            'domain': [('contractor_company_id', '=', self.id)],
            'context': {'default_contractor_company_id': self.id, 'default_source_app': 'contractor',
                        'search_default_open': 1},
        }
