from odoo import api, fields, models
from odoo.exceptions import UserError


class VineyardBottling(models.TransientModel):
    _name = 'vineyard.bottling'
    _description = 'Bottle Wine'

    batch_id = fields.Many2one('vineyard.wine.batch', required=True, ondelete='cascade')
    available = fields.Float(string='In Cellar (L)', related='batch_id.volume')
    bottle_size = fields.Float(string='Bottle Size (L)', related='batch_id.wine_id.bottle_size')
    bottles = fields.Integer(
        required=True, compute='_compute_bottles', store=True, readonly=False, precompute=True)
    litres = fields.Float(
        string='Wine Used (L)', required=True, digits=(12, 2), compute='_compute_litres', store=True, readonly=False,
        precompute=True, help='Raise it to include wine lost on the bottling line.')
    leave_open = fields.Boolean(
        string='Finish in Manufacturing',
        help='Creates the manufacturing order for the bottling line to finish, instead of recording the wine as '
             'bottled now.')

    @api.depends('batch_id')
    def _compute_bottles(self):
        for wizard in self:
            wizard.bottles = int(wizard.available / wizard.bottle_size) if wizard.bottle_size else 0

    @api.depends('bottles', 'batch_id')
    def _compute_litres(self):
        for wizard in self:
            wizard.litres = wizard.bottles * wizard.bottle_size

    def action_confirm(self):
        self.ensure_one()
        if self.batch_id.state != 'cellar':
            raise UserError(self.env._('Only wine in the cellar can be bottled.'))
        if self.bottles <= 0 or self.litres <= 0:
            raise UserError(self.env._('Enter how many bottles were filled and the wine they used.'))
        self.batch_id._bottle(self.bottles, self.litres, finish=not self.leave_open)
