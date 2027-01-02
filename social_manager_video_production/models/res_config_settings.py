from odoo import fields, models

from .video_platform import PARAM_VIDEO_PRODUCTION, video_sync_enabled


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    social_video_production = fields.Boolean(
        string='Video Production', config_parameter=PARAM_VIDEO_PRODUCTION,
        help='Should Social Manager be integrated with the Video Production app?')

    def set_values(self):
        was_enabled = video_sync_enabled(self.env)
        super().set_values()
        if not was_enabled and video_sync_enabled(self.env):
            self.env['video.platform'].sudo()._social_sync_all()
