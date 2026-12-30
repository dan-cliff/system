from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

from .video_commerce import ATTRIBUTION_DAYS, ATTRIBUTION_PARAM


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    video_commerce_attribution_days = fields.Integer(
        string='Days After a Click', config_parameter=ATTRIBUTION_PARAM, default=ATTRIBUTION_DAYS)

    @api.constrains('video_commerce_attribution_days')
    def _check_video_commerce_attribution_days(self):
        for settings in self:
            if settings.video_commerce_attribution_days < 1:
                raise ValidationError(_('Orders must count for at least 1 day after a click.'))
