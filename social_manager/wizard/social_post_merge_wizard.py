from odoo import api, fields, models


class SocialPostMergeWizard(models.TransientModel):
    _name = 'social.post.merge.wizard'
    _description = 'Merge Proposed Posts'

    target_post_id = fields.Many2one(
        'social.post', string='Keep This Proposal', domain="[('state', '=', 'proposed')]",
        help='The selected proposals are merged into this one, which keeps its own title and content.')
    post_ids = fields.Many2many(
        'social.post', 'social_post_merge_wizard_rel', 'wizard_id', 'post_id', string='Proposals to Merge',
        domain="[('state', '=', 'proposed')]")
    # What the kept proposal will have after merging.
    company_ids = fields.Many2many('res.company', string='Companies', compute='_compute_result')
    channel_ids = fields.Many2many('social.channel', string='Pages / Channels', compute='_compute_result')

    @api.depends('target_post_id', 'post_ids')
    def _compute_result(self):
        for wizard in self:
            posts = (wizard.target_post_id | wizard.post_ids)._origin
            wizard.company_ids = posts.company_ids
            wizard.channel_ids = posts.channel_ids

    def action_merge(self):
        self.ensure_one()
        self.target_post_id._merge_proposals(self.post_ids)
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'social.post',
            'res_id': self.target_post_id.id,
            'views': [(False, 'form')],
            'target': 'current',
        }
