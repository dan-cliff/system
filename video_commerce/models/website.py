from odoo import models


class Website(models.Model):
    _inherit = 'website'

    def _prepare_sale_order_values(self, partner_sudo):
        values = super()._prepare_sale_order_values(partner_sudo)
        video = self.env['video.commerce']._visitor_video(self.company_id)
        if video:
            values.update(video_commerce_id=video.id, video_commerce_source='link')
        return values
