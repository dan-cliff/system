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

    def _source_values(self, field_name, record_id):
        """A post can belong to several companies: its actions go to the user's current one when it
        is one of them, else to the post's main company."""
        values = super()._source_values(field_name, record_id)
        if field_name == 'social_post_id' and values.get('company_id'):
            post = self.env['social.post'].sudo().browse(record_id)
            if self.env.company in post.company_ids:
                values['company_id'] = self.env.company.id
        return values
