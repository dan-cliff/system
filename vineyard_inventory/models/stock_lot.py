from odoo import fields, models


class StockLot(models.Model):
    _inherit = 'stock.lot'

    harvest_pick_id = fields.Many2one(
        'vineyard.harvest.pick', string='Harvest Pick', readonly=True, copy=False, index='btree_not_null',
        help='The pick these grapes came from.')
    # Shown to stock users who have no Vineyard permission too.
    vineyard_block_name = fields.Char(string='Block', related='harvest_pick_id.block_id.display_name')
    vineyard_vintage = fields.Date(string='Vintage', related='harvest_pick_id.vintage')
