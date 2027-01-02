from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    vineyard_receive_on_complete = fields.Boolean(
        related='company_id.vineyard_receive_on_complete', readonly=False)
    vineyard_grape_location_id = fields.Many2one(
        related='company_id.vineyard_grape_location_id', readonly=False)
