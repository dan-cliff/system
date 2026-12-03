from odoo import api, fields, models


class AdvancedAction(models.Model):
    _inherit = 'advanced.action'

    source_app = fields.Selection(
        selection_add=[('hazard', 'Hazards')], ondelete={'hazard': 'set default'},
    )
    hazard_id = fields.Many2one(
        'hazard.report', string='Hazard', ondelete='cascade', index='btree_not_null',
    )
    hazard_control_type_id = fields.Many2one(
        'hazard.control.type', string='Hazard Control Type', ondelete='restrict',
        help='Hierarchy of Controls: how this action controls the hazard.',
    )

    @api.model
    def _action_sources(self):
        return super()._action_sources() + [('hazard_id', 'hazard')]
