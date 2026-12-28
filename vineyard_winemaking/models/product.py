from odoo import fields, models


class ProductProduct(models.Model):
    _inherit = 'product.product'

    vineyard_wine_ids = fields.One2many('vineyard.wine', 'bottle_product_id', string='Wines')
