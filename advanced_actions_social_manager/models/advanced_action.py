from odoo import api, fields, models


class AdvancedAction(models.Model):
    _inherit = 'advanced.action'

    source_app = fields.Selection(
        selection_add=[('social', 'Social Manager')], ondelete={'social': 'set default'},
    )
    social_post_id = fields.Many2one(
        'social.post', string='Social Post', ondelete='cascade', index='btree_not_null',
    )

    @api.model
    def _action_sources(self):
        return super()._action_sources() + [('social_post_id', 'social')]
