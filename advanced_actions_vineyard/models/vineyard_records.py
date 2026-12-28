from odoo import api, fields, models


class VineyardActionMixin(models.AbstractModel):
    """A vineyard record that actions are raised from, in the Actions app."""
    _name = 'vineyard.action.mixin'
    _description = 'Vineyard Record with Actions'
    _vineyard_action_field = None

    action_ids = fields.One2many('advanced.action', string='Actions')
    action_count = fields.Integer(string='Actions Raised', compute='_compute_action_counts')
    action_open_count = fields.Integer(string='Open Actions', compute='_compute_action_counts')

    @api.depends('action_ids.state')
    def _compute_action_counts(self):
        for record in self:
            record.action_count = len(record.action_ids)
            record.action_open_count = len(
                record.action_ids.filtered(lambda a: a.state in ('open', 'in_progress')))

    def action_open_actions(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Actions'),
            'res_model': 'advanced.action',
            'view_mode': 'list,kanban,form',
            'domain': [(self._vineyard_action_field, '=', self.id)],
            'context': {f'default_{self._vineyard_action_field}': self.id, 'default_source_app': 'vineyard'},
        }


class VineyardInspection(models.Model):
    _name = 'vineyard.inspection'
    _inherit = ['vineyard.inspection', 'vineyard.action.mixin']
    _vineyard_action_field = 'vineyard_inspection_id'

    action_ids = fields.One2many('advanced.action', 'vineyard_inspection_id', string='Actions')


class VineyardObservation(models.Model):
    _name = 'vineyard.observation'
    _inherit = ['vineyard.observation', 'vineyard.action.mixin']
    _vineyard_action_field = 'vineyard_observation_id'

    action_ids = fields.One2many('advanced.action', 'vineyard_observation_id', string='Actions')
