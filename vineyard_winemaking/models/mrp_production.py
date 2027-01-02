from odoo import fields, models


class MrpProduction(models.Model):
    _inherit = 'mrp.production'

    wine_batch_id = fields.Many2one(
        'vineyard.wine.batch', string='Wine Batch', readonly=True, copy=False, index='btree_not_null')
    # Technical: what the batch does when the order is done.
    wine_production_type = fields.Selection(
        [('make', 'Makes the wine'), ('bottle', 'Bottles the wine')], string='Winemaking', default='make',
        readonly=True, copy=False)

    def write(self, vals):
        res = super().write(vals)
        # Orders finish here, in Manufacturing or in the Work Centre app.
        if vals.get('state') == 'done':
            for production in self.sudo().filtered('wine_batch_id'):
                production.wine_batch_id._production_done(production)
        return res


class StockLot(models.Model):
    _inherit = 'stock.lot'

    wine_batch_id = fields.Many2one(
        'vineyard.wine.batch', string='Wine Batch', readonly=True, copy=False, index='btree_not_null',
        help='The batch this wine (in bulk or bottled) belongs to.')
    # Shown to stock users who have no Vineyard permission too.
    wine_varieties = fields.Char(string='Grape Varieties', related='wine_batch_id.variety_summary')
    wine_blocks = fields.Char(string='From Blocks', related='wine_batch_id.block_summary')
    wine_vintages = fields.Char(string='Vintages', related='wine_batch_id.vintage_summary')
