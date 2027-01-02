from odoo import models

VIDEOS_PER_PRODUCT = 3


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    def _shop_videos(self, website):
        """Newest videos to show on this product's shop page."""
        self.ensure_one()
        return self.env['video.commerce'].sudo().search([
            ('product_line_ids.product_tmpl_id', '=', self.id),
            ('show_on_product_pages', '=', True),
            ('youtube_video_id', '!=', False),
            ('company_id', '=', website.company_id.id),
        ], limit=VIDEOS_PER_PRODUCT)
