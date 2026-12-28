from odoo import api, fields, models


class AdvancedAction(models.Model):
    _inherit = 'advanced.action'

    source_app = fields.Selection(
        selection_add=[('vineyard', 'Vineyard')], ondelete={'vineyard': 'set default'},
    )
    vineyard_inspection_id = fields.Many2one(
        'vineyard.inspection', string='Inspection', ondelete='cascade', index='btree_not_null',
    )
    vineyard_observation_id = fields.Many2one(
        'vineyard.observation', string='Observation', ondelete='cascade', index='btree_not_null',
    )
    vineyard_block_id = fields.Many2one(
        'vineyard.block', string='Block', compute='_compute_vineyard_block_id', store=True,
    )

    @api.depends('vineyard_inspection_id.block_id', 'vineyard_observation_id.block_id')
    def _compute_vineyard_block_id(self):
        for action in self:
            action.vineyard_block_id = (
                action.vineyard_inspection_id.block_id or action.vineyard_observation_id.block_id)

    @api.model
    def _action_sources(self):
        return super()._action_sources() + [
            ('vineyard_inspection_id', 'vineyard'), ('vineyard_observation_id', 'vineyard')]
