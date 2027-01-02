from odoo import api, fields, models

from odoo.addons.bulk_update.models.bulk_update_mixin import MANY2MANY_MODES


class VideoIdeaBulkUpdate(models.TransientModel):
    _inherit = 'video.idea.bulk.update'

    mode_channel_ids = fields.Selection(MANY2MANY_MODES, 'Change Channels', default='none', required=True)
    channel_ids = fields.Many2many('video.platform.channel', string='Channels')

    @api.model
    def _bulk_layout(self):
        layout = super()._bulk_layout()
        layout[-1][1].append('channel_ids')
        return layout
