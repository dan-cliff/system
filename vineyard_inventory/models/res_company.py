from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    vineyard_receive_on_complete = fields.Boolean(string='Receive Grapes on Completion', default=True)
    vineyard_grape_location_id = fields.Many2one(
        'stock.location', string='Receive Grapes Into', check_company=True, domain=[('usage', '=', 'internal')])

    def _vineyard_grape_location(self):
        """Where harvested grapes are received: the chosen location, or the first warehouse's stock."""
        self.ensure_one()
        if self.vineyard_grape_location_id:
            return self.vineyard_grape_location_id
        return self.env['stock.warehouse'].search([('company_id', '=', self.id)], limit=1).lot_stock_id
