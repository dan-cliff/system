from odoo import fields, models
from odoo.exceptions import UserError


class VineyardBatchFinish(models.TransientModel):
    _name = 'vineyard.batch.finish'
    _description = 'Move Wine to Cellar'

    batch_id = fields.Many2one('vineyard.wine.batch', required=True, ondelete='cascade')
    volume = fields.Float(string='Wine Made (L)', required=True, digits=(12, 1))

    def action_confirm(self):
        self.ensure_one()
        if self.volume <= 0:
            raise UserError(self.env._('Enter how many litres of wine were made.'))
        self.batch_id._finish(self.volume)
