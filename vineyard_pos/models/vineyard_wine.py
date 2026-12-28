from odoo import api, fields, models
from odoo.exceptions import UserError


class VineyardWine(models.Model):
    _inherit = 'vineyard.wine'

    sell_cellar_door = fields.Boolean(
        string='Sell at Cellar Door', compute='_compute_sell_cellar_door', inverse='_inverse_sell_cellar_door',
        compute_sudo=True, help='Offer the bottled wine in Point of Sale.')

    @api.depends('bottle_product_id.available_in_pos')
    def _compute_sell_cellar_door(self):
        for wine in self:
            wine.sell_cellar_door = wine.bottle_product_id.available_in_pos

    def _inverse_sell_cellar_door(self):
        for wine in self:
            product = wine.sudo().bottle_product_id
            if product:
                product.available_in_pos = wine.sell_cellar_door
            elif wine.sell_cellar_door:
                raise UserError(self.env._('Create the product of "%s" first.', wine.display_name))

    def _bottles_sold(self):
        """Add the bottles sold in Point of Sale (refunds are negative) to the cellar door."""
        sold = super()._bottles_sold()
        wines = {wine.bottle_product_id: wine for wine in self.sudo()._origin if wine.bottle_product_id}
        if not wines:
            return sold
        Line = self.env['pos.order.line'].sudo()
        domain = [('order_id.state', 'in', ('paid', 'done')), ('product_id', 'in', [product.id for product in wines])]
        if 'sale_order_line_id' in Line._fields:
            domain.append(('sale_order_line_id', '=', False))
        for product, quantity in Line._read_group(domain, ['product_id'], ['qty:sum']):
            key = (wines[product].id, 'cellar_door')
            sold[key] = sold.get(key, 0) + quantity
        return sold
