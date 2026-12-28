from odoo import api, fields, models
from odoo.exceptions import UserError


class VineyardWine(models.Model):
    _inherit = 'vineyard.wine'

    sell_online = fields.Boolean(
        string='Sell Online', compute='_compute_sell_online', inverse='_inverse_sell_online', compute_sudo=True,
        help='Publish the bottled wine in the online store.')

    @api.depends('bottle_product_id.is_published')
    def _compute_sell_online(self):
        for wine in self:
            wine.sell_online = wine.bottle_product_id.is_published

    def _inverse_sell_online(self):
        for wine in self:
            product = wine.sudo().bottle_product_id
            if product:
                product.is_published = wine.sell_online
            elif wine.sell_online:
                raise UserError(self.env._('Create the product of "%s" first.', wine.display_name))
