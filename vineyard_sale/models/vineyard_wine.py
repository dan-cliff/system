from odoo import models


class VineyardWine(models.Model):
    _inherit = 'vineyard.wine'

    def _bottles_sold(self):
        """Add the bottles on confirmed sales orders, by the order's channel."""
        sold = super()._bottles_sold()
        wines = {wine.bottle_product_id: wine for wine in self.sudo()._origin if wine.bottle_product_id}
        if not wines:
            return sold
        groups = self.env['sale.order.line'].sudo()._read_group(
            [('state', '=', 'sale'), ('product_id', 'in', [product.id for product in wines])],
            ['product_id', 'product_uom_id', 'order_id.vineyard_channel_id'], ['product_uom_qty:sum'])
        for product, uom, channel, quantity in groups:
            key = (wines[product].id, channel.code)
            sold[key] = sold.get(key, 0) + uom._compute_quantity(quantity, product.uom_id)
        return sold
