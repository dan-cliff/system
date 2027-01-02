from odoo import fields, models


class VineyardVariety(models.Model):
    _inherit = 'vineyard.variety'

    grape_product_id = fields.Many2one(
        'product.product', string='Grape Product', ondelete='restrict', copy=False,
        domain=[('is_storable', '=', True), ('tracking', '=', 'lot')],
        help='Harvested grapes of this variety are received into stock as this product (tracked by lot). '
             'Left empty, it is created when the first grapes are received.')

    def _get_grape_product(self):
        self.ensure_one()
        if not self.grape_product_id:
            self.sudo().grape_product_id = self.env['product.product'].sudo().create({
                'name': self.env._('%s Grapes', self.name),
                'type': 'consu',
                'is_storable': True,
                'tracking': 'lot',
                'uom_id': self.env.ref('uom.product_uom_kgm').id,
                'sale_ok': False,
                'purchase_ok': True,
                'company_id': False,
            })
        return self.grape_product_id


class VineyardGrapeGrade(models.Model):
    _inherit = 'vineyard.grape.grade'

    receive_in_stock = fields.Boolean(
        string='Goes into Stock', default=True, help='Picks of this grade are received into stock.')
