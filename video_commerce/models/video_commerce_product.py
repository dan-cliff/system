import re

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

TIMESTAMP_RE = re.compile(r'^(\d+:)?[0-5]?\d:[0-5]\d$')


class VideoCommerceProduct(models.Model):
    """A product featured in a video."""
    _name = 'video.commerce.product'
    _description = 'Product in a Video'
    _order = 'sequence, id'
    _rec_name = 'product_tmpl_id'
    _check_company_auto = True

    video_id = fields.Many2one('video.commerce', string='Video', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='video_id.company_id', store=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    sequence = fields.Integer(default=10)
    product_tmpl_id = fields.Many2one(
        'product.template', string='Product', required=True, ondelete='cascade', index=True, check_company=True,
        domain="[('sale_ok', '=', True)]")
    timestamp = fields.Char(string='Appears At', help='When the product appears in the video, e.g. 2:15.')
    is_in_shop = fields.Boolean(
        string='In the Shop', related='product_tmpl_id.is_published',
        help='Customers only see products that are published in the shop.')
    link_url = fields.Char(string='Tracked Link', compute='_compute_link_url')
    click_count = fields.Integer(string='Clicks', compute='_compute_results')
    quantity_sold = fields.Float(string='Sold', compute='_compute_results', digits='Product Unit')
    sales_total = fields.Monetary(
        string='Sales', compute='_compute_results', help='Sales before tax on orders that came from this video.')

    _product_unique = models.Constraint('UNIQUE (video_id, product_tmpl_id)', 'This product is already in the video.')

    @api.depends('video_id.link_url', 'product_tmpl_id')
    def _compute_link_url(self):
        for line in self:
            video, product = line.video_id, line.product_tmpl_id
            line.link_url = (
                f'{video.get_base_url()}{video._link_path(product._origin)}' if video.link_code and product else False)

    def _compute_results(self):
        videos, products = self.video_id._origin, self.product_tmpl_id._origin
        clicks = {
            (video.id, product.id): count
            for video, product, count in self.env['video.commerce.visit'].sudo()._read_group(
                [('video_id', 'in', videos.ids), ('product_tmpl_id', 'in', products.ids)],
                ['video_id', 'product_tmpl_id'], ['count:sum'])}
        sold = {}
        for sale_line in self.env['sale.order.line'].sudo().search([
            ('order_id.video_commerce_id', 'in', videos.ids),
            ('product_id.product_tmpl_id', 'in', products.ids),
            ('state', '=', 'sale'),
        ]):
            order, product = sale_line.order_id, sale_line.product_id
            entry = sold.setdefault((order.video_commerce_id.id, product.product_tmpl_id.id), [0.0, 0.0])
            entry[0] += sale_line.product_uom_id._compute_quantity(sale_line.product_uom_qty, product.uom_id)
            entry[1] += order.currency_id._convert(
                sale_line.price_subtotal, order.company_id.currency_id, order.company_id,
                order.date_order or fields.Date.today())
        for line in self:
            key = (line.video_id._origin.id, line.product_tmpl_id._origin.id)
            line.click_count = clicks.get(key, 0)
            line.quantity_sold, line.sales_total = sold.get(key, (0.0, 0.0))

    @api.constrains('timestamp')
    def _check_timestamp(self):
        for line in self:
            if line.timestamp and not TIMESTAMP_RE.match(line.timestamp):
                raise ValidationError(_('Enter the time in the video as minutes and seconds, e.g. 2:15.'))

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines.video_id._sync_discount_products()
        return lines

    def write(self, vals):
        result = super().write(vals)
        if 'product_tmpl_id' in vals:
            self.video_id._sync_discount_products()
        return result

    def unlink(self):
        videos = self.video_id
        result = super().unlink()
        videos.exists()._sync_discount_products()
        return result
